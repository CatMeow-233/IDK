#include "crc.h"
static unsigned long oracle(const unsigned char *b) { return crc_two(b); }
