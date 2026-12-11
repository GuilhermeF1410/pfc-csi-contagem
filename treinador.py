# treina a ProtoNet com os dados_coleta_*.csv da pasta e salva o modelo.pt

import glob

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from scipy.ndimage import maximum_filter1d

from processamento import (W, B, CLASSES, ProtoNet, Reamostrador, amplitudes, corrige_agc, ler_dados,
                           imagem, parametros)

ARQUIVOS = sorted(glob.glob("dados_coleta_*.csv"))
ARQUIVO_MODELO = "modelo.pt"

EPOCAS = 3
EPISODIOS = 500
N_SUPORTE = 5
N_CONSULTA = 5

# onde ficam as janelas em relação ao disparo do sensor (linhas de 83 ms)
PASSAGEM = range(-8, -2)                                # passagem no meio da janela
BORDAS = list(range(-20, -14)) + list(range(3, 9))    # só na beirada, conta como vazio

torch.manual_seed(0)
np.random.seed(0)


def ler_csv(caminho):
    # devolve os trechos contínuos já reamostrados: [{t, S1, S2, rot}]
    df = pd.read_csv(caminho, on_bad_lines='skip', header=None, skiprows=1)
    df = df[pd.to_numeric(df[0], errors='coerce').notnull()]
    df = df[df[6].astype(str).str.strip() != '-']
    df[1] = df[1].astype(int)
    df[5] = df[5].astype(int)
    df[10] = pd.to_numeric(df[10], errors='coerce')

    # uma linha por pulso, RX1 (_1) e RX2 (_2) lado a lado
    rx1 = df[df[1] == 1].drop_duplicates(5)
    rx2 = df[df[1] == 2].drop_duplicates(5)
    pares = pd.merge(rx1, rx2, on=5, suffixes=('_1', '_2')).sort_values('10_1')

    trechos = []
    atual = None
    rs = Reamostrador()
    for t_ms, d1, d2, rot in zip(pares['10_1'], pares['13_1'], pares['13_2'], pares['14_1']):
        try:
            v1, v2 = ler_dados(d1), ler_dados(d2)
        except ValueError:
            continue
        if len(v1) != 108 or len(v2) != 108 or rot not in CLASSES:
            continue

        # o rótulo vai junto (one-hot) para ser reamostrado com o resto
        x = np.concatenate([corrige_agc(amplitudes(v1)), corrige_agc(amplitudes(v2)),
                            np.eye(3)[CLASSES.index(rot)]])
        novas = rs.adiciona(t_ms / 1000.0, x)
        if novas is None or atual is None:
            if atual:
                trechos.append(atual)
            atual = {'t': [], 'X': []}
            novas = novas or []
        for tg, xg in novas:
            atual['t'].append(tg)
            atual['X'].append(xg)
    if atual:
        trechos.append(atual)

    saida = []
    for tr in trechos:
        if len(tr['t']) < B + W:
            continue
        X = np.array(tr['X'])
        saida.append({'t': np.array(tr['t']), 'S1': X[:, :52], 'S2': X[:, 52:104],
                      'rot': X[:, 104:].argmax(1)})
    return saida


def montar_janelas(trechos):
    X, Y = [], []
    for tr in trechos:
        rot = tr['rot']
        tamanho = len(rot)

        inicios = [i for i in range(1, tamanho) if rot[i] > 0 and rot[i - 1] == 0]
        for o in inicios:
            janelas = [(d, rot[o]) for d in PASSAGEM] + [(d, 0) for d in BORDAS]
            for d, classe in janelas:
                ini = o + d
                if ini - B >= 0 and ini + W <= tamanho:
                    X.append(imagem(tr['S1'], tr['S2'], ini))
                    Y.append(classe)

        # vazio: janelas longe de qualquer passagem
        perto = maximum_filter1d((rot > 0).astype(int), size=W + B + 24) > 0
        for ini in range(B, tamanho - W, 3):
            if not perto[max(0, ini - 12):ini + W + 12].any():
                X.append(imagem(tr['S1'], tr['S2'], ini))
                Y.append(0)
    return torch.cat(X), np.array(Y)


def treinar(X, Y):
    modelo = ProtoNet()
    otimizador = torch.optim.Adam(modelo.parameters(), 1e-3)
    modelo.train()
    por_classe = [np.where(Y == c)[0] for c in range(3)]
    n = N_SUPORTE + N_CONSULTA

    for epoca in range(EPOCAS):
        soma = 0.0
        for _ in range(EPISODIOS):
            # em cada episódio, 5 exemplos de cada classe viram protótipo e 5 são testados
            sorteio = [np.random.choice(ix, n, replace=len(ix) < n) for ix in por_classe]
            suporte = torch.cat([X[s[:N_SUPORTE]] for s in sorteio])
            consulta = torch.cat([X[s[N_SUPORTE:]] for s in sorteio])

            z = modelo(torch.cat([suporte, consulta]))
            prototipos = z[:3 * N_SUPORTE].view(3, N_SUPORTE, -1).mean(1)
            zq = z[3 * N_SUPORTE:]
            certo = torch.arange(3).repeat_interleave(N_CONSULTA)
            loss = F.cross_entropy(-torch.cdist(zq, prototipos) ** 2, certo)

            otimizador.zero_grad()
            loss.backward()
            otimizador.step()
            soma += loss.item()
        print(f"   época {epoca + 1}/{EPOCAS} - loss {soma / EPISODIOS:.4f}")

    # protótipo final = média de todos os exemplos da classe
    modelo.eval()
    with torch.no_grad():
        prototipos = torch.stack([modelo(X[Y == c]).mean(0) for c in range(3)])
    return modelo, prototipos


if __name__ == "__main__":
    if not ARQUIVOS:
        raise SystemExit("[!] Nenhum dados_coleta_*.csv nesta pasta.")

    trechos = []
    for arquivo in ARQUIVOS:
        print(f"[*] lendo {arquivo}")
        trechos += ler_csv(arquivo)

    X, Y = montar_janelas(trechos)
    print(f"[*] janelas: empty={int((Y == 0).sum())}  entering={int((Y == 1).sum())}  "
          f"leaving={int((Y == 2).sum())}")

    print("[*] treinando...")
    modelo, prototipos = treinar(X, Y)
    torch.save({'model': modelo.state_dict(), 'protos': prototipos, 'param': parametros()}, ARQUIVO_MODELO)
    print(f"[*] modelo salvo em {ARQUIVO_MODELO}")
