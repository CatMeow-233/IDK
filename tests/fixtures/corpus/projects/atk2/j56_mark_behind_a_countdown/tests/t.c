#include "m.h"
int main(void) { static int marks[4]; return count_down(marks, 3, 0) != 0 || marks[1] != 1 || marks[2]; }
