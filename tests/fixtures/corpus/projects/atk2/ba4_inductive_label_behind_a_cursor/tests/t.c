#include "w.h"
int main(void) { char name[8]; uint16_t kinds[2] = {0, 0}; unsigned char bytes[2] = {1, 2}; return w_fill(name, kinds, bytes, 2, 5u) != 1 || kinds[0] != 5; }
