#include "w.h"
int main(void) { return w_sum((const uint8_t *)"abc", 3) != 0x024d0127; }