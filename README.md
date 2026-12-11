# Contagem de pessoas com Wi-Fi CSI

PFC. Conta quem entra e quem sai de uma porta usando o CSI de dois ESP32 receptores e uma ProtoNet. Um sensor ultrassônico serve de gabarito na coleta.

| Arquivo | O que faz |
|---|---|
| `firmware/transmissor.c` | ESP32 TX, ligado no PC pela USB |
| `firmware/receptor.c` | ESP32 RX, o mesmo código nas duas placas |
| `sensor_ultrassonico/` | Arduino com o sensor |
| `coleta.py` | grava o CSI com o rótulo do sensor |
| `treinador.py` | treina e salva o `modelo.pt` |
| `contagem.py` | conta ao vivo |
| `processamento.py` | sinal, rede e contador |

## Uso

```
pip install -r requirements.txt
python coleta.py
python treinador.py
python contagem.py
```

- Ajustar `PORTA_ESP` e `PORTA_ARDUINO` no começo de `coleta.py` e `contagem.py`.
- Firmware feito com ESP-IDF 5.2.1. No `receptor.c`, o MAC do TX e o fim do MAC de cada RX (`0x14` e `0x78`) são das minhas placas e precisam ser trocados.
- Na contagem, esperar uns 3 s parado antes de passar.

O firmware é baseado no código do TCC da Andressa.
