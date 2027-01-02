#include "w.h"
int main(void) { int cell = 1, *slot = 0; table_set(&slot, &cell); return slot == &cell ? 0 : 1; }
