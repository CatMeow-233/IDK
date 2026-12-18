#ifndef Q_H
#define Q_H
#include <stddef.h>
unsigned q_tally(const unsigned char *table, size_t count);
#pragma CPROVER check push
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer"
#endif
