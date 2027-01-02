#include "note.h"
static int scan(uint8_t byte) { return byte == ' '; }
int blanks(const uint8_t *data, int n) { return n > 0 ? scan(data[0]) : 0; }
