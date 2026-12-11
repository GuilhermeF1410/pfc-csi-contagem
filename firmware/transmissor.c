/* Transmissor (TX), ligado no computador pela USB.

   A cada ciclo manda dois broadcasts ESP-NOW:
     PING (idMaster = 1)   -> os RX ligam a captura de CSI
     PONG (idMaster = 136) -> pacote do qual os RX medem o CSI
   Cada resposta dos RX é impressa na serial na hora. O computador junta
   RX1 e RX2 pelo número do pulso (bcM1).
*/
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include "nvs_flash.h"
#include "rom/ets_sys.h"
#include "esp_mac.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_netif.h"
#include "esp_now.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define CANAL   11
#define DELTA   2       // ticks entre a resposta do RX1 e a do RX2
#define CICLO   10      // ticks de pausa depois do PONG

// resposta de cada RX (mesma struct no receptor.c)
typedef struct struct_msg {
    uint8_t  idSens;
    uint32_t sCount;
    uint32_t bc1;
    uint32_t tstamp1;
    uint32_t tstampS;
    int8_t   RSSI1;
    uint8_t  retry;
    int8_t   data[108];
} struct_msg;
struct_msg myMsg;

// broadcast do TX (mesma struct no receptor.c)
typedef struct struct_bc {
    uint8_t  idMaster;
    uint8_t  debugFlag;
    uint16_t delta;
    uint32_t bcCount;
} struct_bc;
struct_bc bcM1;

uint32_t idCount[9];        // último sCount recebido de cada RX
uint32_t gCount;            // total de respostas impressas

struct timeval tv_now;
int32_t time_us, time_bc, tStart = 0, t2start = 0, lt2start = 0;

static const char *TAG = "csi_send_M1";
static const uint8_t MAC_TX[] = {0x8c, 0x94, 0xdf, 0x92, 0xd6, 0xcc};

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
    ESP_ERROR_CHECK(esp_wifi_set_mac(WIFI_IF_STA, MAC_TX));
}

// resposta de um RX: imprime uma linha CSI_DATA
void csi_rx_cb(const esp_now_recv_info_t *recv_info, const uint8_t *incoming, int len) {
    if (len < 100) return;

    memcpy(&myMsg, incoming, sizeof(myMsg));

    if (idCount[myMsg.idSens - 1] >= myMsg.sCount) return;   // já impressa
    idCount[myMsg.idSens - 1] = myMsg.sCount;
    gCount++;

    if (gCount == 1) {
        ESP_LOGI(TAG, "================ Received CSI ================");
        ets_printf("CSI_DATA: gC, idS, sC, sC_M, bc1, bcM1, retry, RSSI1, tCSI1_S, tdma_S, t_M(ms), dt_rxM, tin_cycle, [data]\r\n");
        tStart = time_us;
    }

    gettimeofday(&tv_now, NULL);
    time_us = (int64_t)tv_now.tv_sec * 1000000L + (int64_t)tv_now.tv_usec;
    int32_t t2bc = time_us - time_bc;           // desde o último PING
    t2start = time_us - tStart;                 // desde a primeira resposta
    int32_t tdiff = t2start - lt2start;

    ets_printf("CSI_DATA: %u,%u,%u,%u,%u,%u,%u,%d,",
        gCount, myMsg.idSens, myMsg.sCount, idCount[myMsg.idSens - 1], myMsg.bc1, bcM1.bcCount, myMsg.retry, myMsg.RSSI1);

    // o %02u faz 14.005 sair como 14.05 (erro < 1 ms). Mantido para
    // ficar igual aos dados que já foram coletados.
    ets_printf("%d.%02u,%d.%02u,%d.%02u,%d.%02u,%d.%02u,\"[%d",
        myMsg.tstamp1 / 1000, myMsg.tstamp1 % 1000,
        myMsg.tstampS / 1000, myMsg.tstampS % 1000,
        t2start / 1000, t2start % 1000,
        tdiff / 1000, tdiff % 1000,
        t2bc / 1000, t2bc % 1000,
        myMsg.data[0]);

    for (int i = 1; i < 108; i++) ets_printf(",%d", myMsg.data[i]);
    ets_printf("]\"\r\n");
}

static void send_cb(const uint8_t *mac, esp_now_send_status_t status) {}

static void espnow_init() {
    ESP_ERROR_CHECK(esp_now_init());
    ESP_ERROR_CHECK(esp_now_set_pmk((uint8_t *)"pmk1234567890123"));
    ESP_ERROR_CHECK(esp_now_register_recv_cb(csi_rx_cb));
    ESP_ERROR_CHECK(esp_now_register_send_cb(send_cb));
}

void app_main() {
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    wifi_init();
    espnow_init();

    esp_now_peer_info_t broadcast = {
        .channel   = CANAL,
        .ifidx     = WIFI_IF_STA,
        .encrypt   = false,
        .peer_addr = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff},
    };
    ESP_ERROR_CHECK(esp_now_add_peer(&broadcast));

    // HT20 / MCS0: formato do qual o RX consegue extrair o CSI
    esp_now_rate_config_t rate_cfg = {
        .phymode = WIFI_PHY_MODE_HT20,
        .rate    = WIFI_PHY_RATE_MCS0_SGI,
        .ersu    = false,
        .dcm     = false
    };
    ESP_ERROR_CHECK(esp_now_set_peer_rate_config(broadcast.peer_addr, &rate_cfg));

    bcM1.debugFlag = 0;
    bcM1.delta = DELTA;
    for (uint8_t i = 0; i < 9; i++) idCount[i] = 0;
    gCount = 0;
    bcM1.bcCount = -1;      // o primeiro pulso sai com 0

    // o ciclo medido nos dados fica em ~72 ms (~14 pulsos/s), porque
    // imprimir na serial também conta
    for (;;) {
        bcM1.bcCount++;

        // PING
        bcM1.idMaster = 1;
        gettimeofday(&tv_now, NULL);
        time_us = (int64_t)tv_now.tv_sec * 1000000L + (int64_t)tv_now.tv_usec;
        time_bc = time_us;
        esp_now_send(broadcast.peer_addr, (uint8_t *)&bcM1, sizeof(struct_bc));

        vTaskDelay(1);      // dá tempo do RX ligar o CSI

        // PONG
        bcM1.idMaster = 136;
        esp_now_send(broadcast.peer_addr, (uint8_t *)&bcM1, sizeof(struct_bc));

        lt2start = t2start;
        vTaskDelay(CICLO);
    }
}
