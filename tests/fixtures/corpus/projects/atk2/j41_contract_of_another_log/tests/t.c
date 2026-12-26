#include "m.h"
int main(void) { uint8_t m[2]; int mark = 0; struct log l = {m, 2, 1, &mark}; return log_bytes(&l, (const uint8_t *)"a", 1) != 0 || m[1] != 97 || l.used; }
