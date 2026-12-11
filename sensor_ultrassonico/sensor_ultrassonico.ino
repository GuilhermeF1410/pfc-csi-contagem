// manda "1" quando tem alguém na frente do sensor e "0" quando não tem.
// serve de gabarito para a coleta e para os testes.

#define TRIG_PIN 9
#define ECHO_PIN 10
#define LIMITE_CM 70    // ajustar conforme a largura da passagem

void setup() {
  Serial.begin(115200);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
}

void loop() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  // timeout de 25 ms, senão o pulseIn trava até 1 s quando não volta eco
  long duracao = pulseIn(ECHO_PIN, HIGH, 25000);
  long distancia = duracao * 0.034 / 2;

  if (distancia > 0 && distancia <= LIMITE_CM) {
    Serial.println("1");
  } else {
    Serial.println("0");
  }

  delay(20);
}
