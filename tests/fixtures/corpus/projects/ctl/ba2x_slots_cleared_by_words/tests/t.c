#include "w.h"
int main(void) { struct slot s[2] = { {true, true, 3, 0}, {false, true, 4, 0} }; return slots_reset(s, 2) != 0 || s[1].size != 0; }
