# Contagem de pessoas por Wi-Fi CSI

Projeto de Final de Curso. O sistema conta as entradas e saídas de pessoas em uma porta a partir da variação do CSI (Channel State Information) medido por dois receptores ESP32. Um sensor ultrassônico, instalado na mesma passagem, fornece o rótulo usado no treinamento e permite conferir o resultado da contagem.

## Funcionamento

1. O transmissor (TX) envia, a cada ciclo, dois pacotes ESP-NOW em broadcast no canal 11. O primeiro (PING) habilita a captura de CSI nos receptores, e o segundo (PONG) é o pacote cujo CSI será medido.
2. Cada receptor (RX1 e RX2) extrai o CSI do PONG e responde ao TX, com um pequeno atraso entre as duas placas para que as respostas não colidam.
3. O TX imprime cada resposta na porta serial. O computador agrupa as respostas das duas placas pelo número do pulso.
4. Os dados são reamostrados em 12 linhas por segundo. Cada janela de 2 s é comparada com a mediana do 1 s anterior e convertida em uma imagem de 28 × 28.
5. Uma rede prototípica (ProtoNet) classifica cada janela como `empty`, `entering` ou `leaving`. Janelas consecutivas de passagem formam uma sequência, e cada sequência válida resulta em uma contagem.

## Estrutura

| Caminho | Descrição |
|---|---|
| `firmware/transmissor.c` | Firmware do ESP32 transmissor, conectado ao computador por USB. |
| `firmware/receptor.c` | Firmware dos ESP32 receptores. O mesmo código é gravado nas duas placas. |
| `sensor_ultrassonico/` | Sketch do Arduino que envia `1` quando há alguém diante do sensor e `0` caso contrário. |
| `coleta.py` | Grava o CSI das duas placas junto com o rótulo do sensor. |
| `treinador.py` | Treina a rede com os arquivos `dados_coleta_*.csv` e gera o `modelo.pt`. |
| `contagem.py` | Realiza a contagem ao vivo e salva a sessão em `resultados/`. |
| `processamento.py` | Tratamento do sinal, rede neural e regra de contagem, compartilhados pelos demais scripts. |

## Requisitos

- 3 placas ESP32 (1 transmissor e 2 receptores).
- 1 Arduino com sensor ultrassônico, necessário na coleta e opcional na contagem.
- ESP-IDF 5.2.1 para compilar o firmware.
- Python 3 com as bibliotecas de `requirements.txt`:

```
pip install -r requirements.txt
```

## Configuração

- Em `firmware/receptor.c`, o endereço MAC do transmissor e os finais dos MACs dos receptores (`0x14` para o RX1 e `0x78` para o RX2) correspondem às placas usadas no projeto. Devem ser substituídos pelos das placas utilizadas.
- Em `coleta.py` e `contagem.py`, ajustar `PORTA_ESP` (ESP32 transmissor) e `PORTA_ARDUINO`. Em `contagem.py`, `PORTA_ARDUINO = None` executa a contagem sem o sensor.
- Em `sensor_ultrassonico.ino`, `LIMITE_CM` define a distância de detecção e deve ser ajustada à largura da passagem.

## Utilização

1. Gravar o firmware nas placas e posicionar os receptores e o sensor na porta.
2. Executar `python coleta.py` e atravessar a porta alternando entre entrada e saída. A tecla `E` ou `S` (Windows) corrige o sentido da próxima passagem. Encerrar com `Ctrl+C`. Cada execução gera um arquivo `dados_coleta_*.csv`.
3. Executar `python treinador.py` para treinar a rede e gerar o `modelo.pt`.
4. Executar `python contagem.py`. Manter a passagem livre por cerca de 3 s antes da primeira travessia. Encerrar com `Ctrl+C`.

Ao final de cada sessão, a pasta `resultados/<data>_<NOME_SESSAO>/` contém:

- `gravacao.csv`: sinal registrado, no mesmo formato da coleta.
- `contagens.csv`: instante e sentido de cada contagem feita pelo sistema.
- `comparacao.csv`: gerado somente com o sensor conectado. Classifica cada passagem como `certa`, `trocada` ou `nao_contada` e lista as contagens excedentes como `a_mais`.

## Observações

- Alterações em `processamento.py` exigem novo treinamento, pois o `modelo.pt` é válido apenas para os parâmetros com os quais foi treinado.
- O firmware é baseado no código do TCC da Andressa, adaptado para um transmissor e dois receptores.
