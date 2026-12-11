/* Receptor (RX1 e RX2). Mesmo programa nas duas placas, o MAC define quem é quem.

   PING do TX (idMaster = 1)   -> liga a captura de CSI
   PONG do TX (idMaster = 136) -> guarda o CSI e responde ao TX
   O RX2 espera "delta" ticks a mais para as respostas não colidirem.
*/
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include "nvs_flash.h"
#include "esp_mac.h"
#include "rom/ets_sys.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_netif.h"
#include "esp_now.h"

#define CANAL   11

// resposta para o TX (mesma struct no transmissor.c)
typedef struct struct_msg {
    uint8_t  idSens;
    uint32_t sCount;
    uint32_t bc1;
    uint32_t tstamp1;
    uint32_t tstampS;       // não usado, sai sempre 0
    int8_t   RSSI1;
    uint8_t  retry;
    int8_t   data[108];
} struct_msg;
struct_msg myMsg;

// broadcast do TX (mesma struct no transmissor.c)
typedef struct struct_bc {
    uint8_t  idMaster;
    uint8_t  debugFlag;
    uint16_t delta;
    uint32_t bcCount;
} struct_bc;
struct_bc bcM1;

int32_t LStamp1 = 0, LStamp = 0;   // timestamp do último CSI aceito
uint8_t myMAC[6], seqSens = 0;

volatile uint8_t sendNow = 0;

static void wifi_init() {
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_netif_init());
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(ESP_IF_WIFI_STA, WIFI_BW_HT40));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_channel(CANAL, WIFI_SECOND_CHAN_BELOW));
}

static void wifi_csi_rx_cb(void *ctx, wifi_csi_info_t *info) {
    if (!info || !info->buf) return;

    const wifi_pkt_rx_ctrl_t *rx_ctrl = &info->rx_ctrl;
    LStamp = rx_ctrl->timestamp;

    // só o PONG do TX (MAC termina em cc), uma vez por pacote
    if (info->mac[5] == 0xcc && LStamp > LStamp1 && bcM1.idMaster == 136) {
        ESP_ERROR_CHECK(esp_wifi_set_csi(false));
        myMsg.tstamp1 = rx_ctrl->timestamp;
        myMsg.RSSI1 = rx_ctrl->rssi;
        memcpy(&myMsg.data[0], &info->buf[12], 108);
        LStamp1 = LStamp;
        myMsg.bc1++;
        sendNow = 1;
    }
}

static void now_send_cb(const uint8_t *mac, esp_now_send_status_t status) {
    if (status != 0) myMsg.retry++;
    else myMsg.retry = 0;
}

static void now_recv_cb(const esp_now_recv_info_t *recv_info, const uint8_t *incoming, int len) {
    memcpy(&bcM1, incoming, sizeof(bcM1));

    if (bcM1.bcCount == 0) {    // TX reiniciou
        myMsg.sCount = 0;
        myMsg.bc1 = 0;
    }

    if (bcM1.idMaster == 1) {
        ESP_ERROR_CHECK(esp_wifi_set_csi(true));
    }
}

static void wifi_csi_init() {
    // sem modo promíscuo o CSI não é entregue
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous(true));
    wifi_promiscuous_filter_t filter = { .filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT };
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous_filter(&filter));

    wifi_csi_config_t csi_config = {
        .lltf_en = true, .htltf_en = false, .stbc_htltf2_en = false,
        .ltf_merge_en = false, .channel_filter_en = false,
        .manu_scale = false, .shift = false,
    };
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi_config));
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(wifi_csi_rx_cb, NULL));
    ESP_ERROR_CHECK(esp_now_register_recv_cb(now_recv_cb));
    ESP_ERROR_CHECK(esp_now_register_send_cb(now_send_cb));
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));
}

void app_main() {
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    wifi_init();
    ESP_ERROR_CHECK(esp_now_init());
    ESP_ERROR_CHECK(esp_now_set_pmk((uint8_t *)"pmk1234567890123"));

    esp_now_peer_info_t tx = {
        .channel   = CANAL,
        .ifidx     = WIFI_IF_STA,
        .encrypt   = false,
        .peer_addr = {0x8c, 0x94, 0xdf, 0x92, 0xd6, 0xcc},
    };
    ESP_ERROR_CHECK(esp_now_add_peer(&tx));
    wifi_csi_init();

    for (uint8_t i = 0; i < 108; i++) myMsg.data[i] = 0;

    // quem sou eu, pelo fim do MAC
    ESP_ERROR_CHECK(esp_base_mac_addr_get(myMAC));
    if (myMAC[5] == 0x14)      { myMsg.idSens = 1; seqSens = 0; }
    else if (myMAC[5] == 0x78) { myMsg.idSens = 2; seqSens = 1; }
    else                       { myMsg.idSens = 3; seqSens = 2; }

    myMsg.sCount = 0;
    myMsg.bc1 = 0;

    for (;;) {
        if (sendNow) {
            sendNow = 0;
            vTaskDelay(bcM1.delta * seqSens);
            myMsg.sCount++;
            esp_now_send(tx.peer_addr, (uint8_t *)&myMsg, sizeof(myMsg));
            vTaskDelay(3);
        }
        vTaskDelay(1);
    }
}
