#include "m.h"
int main(void) { struct level level = { 3, { 1, 0, 1 } }; return count_alive(&level) != 2; }
