# grava o csi das duas placas com o rótulo do sensor ultrassônico.
# passar pela porta indo e voltando, Ctrl+C termina.
# no Windows, E/S (com a janela em foco) corrige o sentido da próxima passagem.

import time
from datetime import datetime

import serial

try:
    import msvcrt
except ImportError:
    msvcrt = None

PORTA_ESP = 'COM3'
PORTA_ARDUINO = 'COM8'
BAUD_RATE = 115200

PESSOA = "A"
PRIMEIRA_PASSAGEM = "entering"
TEMPO_CARENCIA = 1.0    # s sem detecção = pessoa terminou de passar
MAX_DT_RXM = 750        # descarta pacote atrasado demais

CABECALHO = "gC,idS,sC,sC_M,bc1,bcM1,retry,RSSI1,tCSI1_S,tdma_S,t_M(ms),dt_rxM,tin_cycle,data,label\n"


def outra_direcao(d):
    return "leaving" if d == "entering" else "entering"


def main():
    esp = serial.Serial(PORTA_ESP, BAUD_RATE, timeout=0.1)
    arduino = serial.Serial(PORTA_ARDUINO, BAUD_RATE, timeout=0.1)
    arquivo = f"dados_coleta_lab_{PESSOA}_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"

    rotulo = "empty"
    proxima = PRIMEIRA_PASSAGEM
    em_passagem = False
    ultima_deteccao = 0.0
    buffer = {}     # pulso -> {placa: linha}

    print(f"[*] Gravando em {arquivo}. Próxima passagem: {proxima.upper()}")

    with open(arquivo, "w", encoding="utf-8") as f:
        f.write(CABECALHO)
        try:
            while True:
                agora = time.time()

                if msvcrt and msvcrt.kbhit():
                    tecla = msvcrt.getch().decode('utf-8', errors='ignore').lower()
                    if tecla == 'e':
                        proxima = "entering"
                        print("[*] Próxima: ENTERING")
                    elif tecla == 's':
                        proxima = "leaving"
                        print("[*] Próxima: LEAVING")

                # sensor manda "1" quando tem alguém na frente
                while arduino.in_waiting:
                    if arduino.readline().decode('utf-8', errors='ignore').strip() != "1":
                        continue
                    ultima_deteccao = agora
                    if not em_passagem:
                        em_passagem = True
                        rotulo = proxima
                        print(f"    {rotulo.upper()}")

                if em_passagem and agora - ultima_deteccao > TEMPO_CARENCIA:
                    em_passagem = False
                    rotulo = "empty"
                    proxima = outra_direcao(proxima)

                # só grava quando as duas placas responderam ao mesmo pulso
                for _ in range(200):
                    if esp.in_waiting == 0:
                        break
                    linha = esp.readline().decode('utf-8', errors='ignore').strip()
                    if not linha.startswith("CSI_DATA:") or "idS" in linha:
                        continue
                    linha = linha.replace("CSI_DATA: ", "")
                    try:
                        cab = linha.split(',"[')[0].split(',')
                        placa, pulso, dt_rxm = int(cab[1]), int(cab[5]), float(cab[11])
                    except (ValueError, IndexError):
                        continue
                    if dt_rxm > MAX_DT_RXM:
                        continue

                    buffer.setdefault(pulso, {})[placa] = linha
                    if 1 in buffer[pulso] and 2 in buffer[pulso]:
                        f.write(f"{buffer[pulso][1]},{rotulo}\n")
                        f.write(f"{buffer[pulso][2]},{rotulo}\n")
                        for k in [k for k in buffer if k <= pulso]:
                            del buffer[k]
                    for k in [k for k in buffer if k < pulso - 50]:
                        del buffer[k]

                time.sleep(0.001)
        except KeyboardInterrupt:
            pass

    esp.close()
    arduino.close()
    print(f"\n[*] Salvo em {arquivo}")


if __name__ == "__main__":
    main()
