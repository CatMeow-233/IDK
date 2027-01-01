#include "w.h"
int main(void) { return w_alarm(1, 1, 5, 3, 1) != 1 || w_alarm(1, 1, 5, 4, 0) != 0; }
