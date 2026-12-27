#include "w.h"
int main(void) { struct slot s[2] = { {true, true, 3, 0}, {false, true, 4, 0} }; return slots_reset(s, 1) != 0; }
