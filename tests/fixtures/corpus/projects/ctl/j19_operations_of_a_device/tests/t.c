#include "m.h"
int main(void) { struct dev d = {0, 1}; return dev_read(&d) != -1 || dev_read(0) != -1; }
