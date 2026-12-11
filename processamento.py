# sinal -> imagem, rede e contador. usado pelo treinador e pela contagem.
# se mudar algo aqui, treinar de novo.

from itertools import groupby

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

FS = 12.0       # linhas por segundo depois de reamostrar
W = 24          # janela da imagem (2 s)
B = 12          # referência, 1 s antes da janela
GAP = 0.6       # buraco maior que isso (s) recomeça o histórico
ESCALA = 0.1
NULAS = [26, 53]    # subportadoras sem sinal

CLASSES = ["empty", "entering", "leaving"]


def ler_dados(texto):
    texto = str(texto).strip().strip('"').strip('[]')
    return np.array([float(x) for x in texto.split(',')])


def amplitudes(dados):
    # chega imag, real, imag, real... (108 números = 54 subportadoras)
    v = np.asarray(dados, float)
    amp = np.abs(v[0::2] + 1j * v[1::2])
    return np.delete(amp, NULAS)


def corrige_agc(amp):
    # o ganho automático muda o nível do pacote todo, então divide pela média
    media = amp.mean()
    if media == 0:
        media = 1e-8
    return amp / media


def imagem(S1, S2, i):
    # janela [i, i+W) comparada com a mediana do 1 s anterior
    ref1 = np.median(S1[i - B:i], axis=0)
    ref2 = np.median(S2[i - B:i], axis=0)
    var1 = S1[i:i + W] / ref1 - 1
    var2 = S2[i:i + W] / ref2 - 1
    juntas = np.concatenate([var1, var2], axis=1)
    juntas = np.clip(juntas / ESCALA, -6, 6)

    x = torch.tensor(juntas).float()[None, None]
    return F.interpolate(x, size=(28, 28), mode='bilinear', align_corners=False)


class Reamostrador:
    # os pares chegam em intervalos irregulares, aqui viram uma grade de FS por segundo

    def __init__(self):
        self.t_ant = None
        self.x_ant = None
        self.t_prox = None

    def adiciona(self, t, x):
        # devolve [(t, linha), ...], ou None se teve buraco no sinal
        if self.t_ant is None:
            self.t_ant, self.x_ant, self.t_prox = t, x, t
            return []
        if t <= self.t_ant:
            return []
        if t - self.t_ant > GAP:
            self.t_ant, self.x_ant, self.t_prox = t, x, t
            return None

        linhas = []
        while self.t_prox <= t:
            a = (self.t_prox - self.t_ant) / (t - self.t_ant)
            linhas.append((self.t_prox, (1 - a) * self.x_ant + a * x))
            self.t_prox += 1.0 / FS
        self.t_ant, self.x_ant = t, x
        return linhas


def bloco_conv(entrada, saida):
    return nn.Sequential(
        nn.Conv2d(entrada, saida, 3, padding=1),
        nn.BatchNorm2d(saida),
        nn.ReLU(),
        nn.MaxPool2d(2),
    )


class ProtoNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = nn.Sequential(
            bloco_conv(1, 64),
            bloco_conv(64, 64),
            bloco_conv(64, 64),
            nn.Flatten(),
        )

    def forward(self, x):
        return self.encoder(x)


def classificar(modelo, prototipos, x):
    # classe = protótipo mais perto, confiança = softmax das distâncias
    with torch.no_grad():
        d = torch.cdist(modelo(x), prototipos) ** 2
    classe = d.argmin(1).numpy()
    confianca = F.softmax(-d, 1).max(1).values.numpy()
    return classe, confianca


def parametros():
    return {'FS': FS, 'W': W, 'B': B, 'SCALE': ESCALA}


def carregar_modelo(arquivo):
    salvo = torch.load(arquivo, weights_only=False)
    if salvo.get('param') != parametros():
        raise SystemExit("[!] O modelo foi treinado com outro processamento. Rode o treinador de novo.")
    modelo = ProtoNet()
    modelo.load_state_dict(salvo['model'])
    modelo.eval()
    return modelo, salvo['protos']


class Contador:
    # janelas de passagem seguidas formam uma sequência. quando volta o vazio
    # ("fim" janelas seguidas), conta uma vez, no sentido do maior bloco.
    # sequência com menos de "minimo" janelas é ruído.

    def __init__(self, confianca=0.85, minimo=6, fim=4):
        self.confianca = confianca
        self.minimo = minimo
        self.fim = fim
        self.seq = []
        self.vazias = 0

    def janela(self, classe, conf):
        # devolve 'entering', 'leaving' ou None
        if classe > 0 and conf >= self.confianca:
            self.seq.append(classe)
            self.vazias = 0
            return None

        if self.seq:
            self.vazias += 1
            if self.vazias >= self.fim:
                return self.encerra()
        return None

    def encerra(self):
        sentido = None
        if len(self.seq) >= self.minimo:
            blocos = [list(g) for _, g in groupby(self.seq)]
            maior = max(blocos, key=len)
            sentido = CLASSES[maior[0]]
        self.seq = []
        self.vazias = 0
        return sentido
