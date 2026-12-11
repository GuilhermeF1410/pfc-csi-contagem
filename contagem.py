# conta ao vivo quem entrou e saiu. com o Arduino ligado, compara com o sensor.
# salva em resultados/<data>_<NOME_SESSAO>/. Ctrl+C encerra.
# no Windows, E/S corrige o sentido da próxima passagem do sensor.

import os
import time
from datetime import datetime

import numpy as np
import pandas as pd
import serial

from processamento import (W, B, Reamostrador, Contador, amplitudes, corrige_agc, ler_dados, imagem,
                           classificar, carregar_modelo)

try:
    import msvcrt
except ImportError:
    msvcrt = None

PORTA_ESP = 'COM3'
PORTA_ARDUINO = 'COM8'      # None = só conta, sem sensor
BAUD_RATE = 115200
ARQUIVO_MODELO = "modelo.pt"
CONFIANCA = 0.85
MAX_DT_RXM = 750

NOME_SESSAO = "teste"
PRIMEIRA_PASSAGEM = "entering"
TEMPO_CARENCIA = 1.0
PASTA_RESULTADOS = "resultados"

ANTES, DEPOIS = 2.0, 1.5    # a contagem vale para a passagem se começou de 2 s antes a 1,5 s depois
CABECALHO = "gC,idS,sC,sC_M,bc1,bcM1,retry,RSSI1,tCSI1_S,tdma_S,t_M(ms),dt_rxM,tin_cycle,data,label\n"

modelo, prototipos = carregar_modelo(ARQUIVO_MODELO)


def outra_direcao(d):
    return "leaving" if d == "entering" else "entering"


class Sistema:
    def __init__(self):
        self.rs = Reamostrador()
        self.S1, self.S2, self.T = [], [], []
        self.contador = Contador(confianca=CONFIANCA)
        self.pessoas = 0
        self.contagens = []     # (início da sequência, hora da contagem, sentido)
        self.t_seq = None

    def novo_par(self, t, dados1, dados2):
        x = np.concatenate([corrige_agc(amplitudes(dados1)), corrige_agc(amplitudes(dados2))])
        novas = self.rs.adiciona(t, x)
        if novas is None:
            # buraco no sinal: fecha o que estava aberto e recomeça
            self.registra(self.contador.encerra(), t)
            self.S1, self.S2, self.T = [], [], []
            return

        for tg, linha in novas:
            self.S1.append(linha[:52])
            self.S2.append(linha[52:])
            self.T.append(tg)
            if len(self.S1) > B + W + 50:
                self.S1.pop(0)
                self.S2.pop(0)
                self.T.pop(0)
            if len(self.S1) < B + W:        # precisa de 3 s de sinal
                continue

            img = imagem(np.array(self.S1), np.array(self.S2), len(self.S1) - W)
            classe, conf = classificar(modelo, prototipos, img)

            estava_vazio = not self.contador.seq
            sentido = self.contador.janela(int(classe[0]), float(conf[0]))
            if estava_vazio and self.contador.seq:
                self.t_seq = self.T[-W]
            self.registra(sentido, tg)

    def registra(self, sentido, t):
        if not sentido:
            return
        if sentido == "entering":
            self.pessoas += 1
            print(f"ENTROU | pessoas na sala: {self.pessoas}")
        else:
            self.pessoas = max(0, self.pessoas - 1)
            print(f"SAIU   | pessoas na sala: {self.pessoas}")
        self.contagens.append((self.t_seq, t, sentido))


def passagens_do_sensor(tempos, rotulos):
    passagens = []
    anterior = "empty"
    for t, r in zip(tempos, rotulos):
        if r in ("entering", "leaving") and r != anterior:
            passagens.append((t, r))
        anterior = r
    return passagens


def comparar(contagens, passagens, t0):
    # cada passagem fica com a contagem mais perto, a que sobra é "a_mais"
    usadas = set()
    linhas = []
    for n, (o, real) in enumerate(passagens, start=1):
        cand = [j for j, c in enumerate(contagens) if o - ANTES <= c[0] <= o + DEPOIS and j not in usadas]
        sistema = ""
        if cand:
            j = min(cand, key=lambda j: abs(contagens[j][0] - o))
            usadas.add(j)
            sistema = contagens[j][2]

        if not sistema:
            resultado = "nao_contada"
        elif sistema == real:
            resultado = "certa"
        else:
            resultado = "trocada"
        linhas.append(dict(passagem=n, t=round(o - t0, 2), sentido_real=real, sentido_sistema=sistema,
                           resultado=resultado))

    for j, c in enumerate(contagens):
        if j not in usadas:
            linhas.append(dict(passagem=None, t=round(c[1] - t0, 2), sentido_real="", sentido_sistema=c[2],
                               resultado="a_mais"))
    return linhas


def main():
    esp = serial.Serial(PORTA_ESP, BAUD_RATE, timeout=0.1)
    arduino = serial.Serial(PORTA_ARDUINO, BAUD_RATE, timeout=0.1) if PORTA_ARDUINO else None

    pasta = os.path.join(PASTA_RESULTADOS, f"{datetime.now().strftime('%Y%m%d_%H%M')}_{NOME_SESSAO}")
    os.makedirs(pasta, exist_ok=True)

    sis = Sistema()
    buffer = {}         # pulso -> {placa: (t, dados, linha)}
    tempos, rotulos = [], []
    rotulo = "empty"
    proxima = PRIMEIRA_PASSAGEM
    em_passagem = False
    ultima_deteccao = 0.0

    print(f"[*] Gravando em {pasta}/. Espere ~3 s de sinal antes de passar. Ctrl+C encerra.")

    with open(os.path.join(pasta, "gravacao.csv"), "w", encoding="utf-8") as f:
        f.write(CABECALHO)
        try:
            while True:
                agora = time.time()

                if msvcrt and msvcrt.kbhit():
                    tecla = msvcrt.getch().decode('utf-8', errors='ignore').lower()
                    if tecla == 'e':
                        proxima = "entering"
                        print("[*] Próxima passagem: ENTERING")
                    elif tecla == 's':
                        proxima = "leaving"
                        print("[*] Próxima passagem: LEAVING")

                # o sentido da passagem do sensor vem da alternância (ida e volta)
                if arduino:
                    while arduino.in_waiting:
                        if arduino.readline().decode('utf-8', errors='ignore').strip() != "1":
                            continue
                        ultima_deteccao = agora
                        if not em_passagem:
                            em_passagem = True
                            rotulo = proxima
                    if em_passagem and agora - ultima_deteccao > TEMPO_CARENCIA:
                        em_passagem = False
                        rotulo = "empty"
                        proxima = outra_direcao(proxima)

                for _ in range(200):
                    if esp.in_waiting == 0:
                        break
                    linha = esp.readline().decode('utf-8', errors='ignore').strip()
                    if not linha.startswith("CSI_DATA:") or "idS" in linha:
                        continue
                    linha = linha.replace("CSI_DATA: ", "")
                    try:
                        cab, dados = linha.split(',"[', 1)
                        cab = cab.split(',')
                        placa, pulso = int(cab[1]), int(cab[5])
                        t_ms, dt_rxm = float(cab[10]), float(cab[11])
                        v = ler_dados(dados.replace(']"', ''))
                    except (ValueError, IndexError):
                        continue
                    if dt_rxm > MAX_DT_RXM or len(v) != 108:
                        continue

                    buffer.setdefault(pulso, {})[placa] = (t_ms, v, linha)
                    if 1 in buffer[pulso] and 2 in buffer[pulso]:
                        (t1, v1, l1), (_, v2, l2) = buffer[pulso][1], buffer[pulso][2]
                        f.write(f"{l1},{rotulo}\n{l2},{rotulo}\n")
                        tempos.append(t1 / 1000.0)
                        rotulos.append(rotulo)
                        sis.novo_par(t1 / 1000.0, v1, v2)
                        for k in [k for k in buffer if k <= pulso]:
                            del buffer[k]
                    for k in [k for k in buffer if k < pulso - 50]:
                        del buffer[k]

                time.sleep(0.001)
        except KeyboardInterrupt:
            pass

    esp.close()
    if arduino:
        arduino.close()
    if not tempos:
        print("[!] Nenhum par RX1+RX2 recebido. Confira a PORTA_ESP.")
        return

    sis.registra(sis.contador.encerra(), tempos[-1])
    t0 = tempos[0]
    pd.DataFrame([dict(t=round(t - t0, 2), sentido=s) for _, t, s in sis.contagens],
                 columns=["t", "sentido"]).to_csv(os.path.join(pasta, "contagens.csv"), index=False)
    if arduino:
        comp = comparar(sis.contagens, passagens_do_sensor(tempos, rotulos), t0)
        pd.DataFrame(comp, columns=["passagem", "t", "sentido_real", "sentido_sistema", "resultado"]
                     ).to_csv(os.path.join(pasta, "comparacao.csv"), index=False)
    print(f"\n[*] Salvo em {pasta}/")


if __name__ == "__main__":
    main()
