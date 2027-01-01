#include <assert.h>
#include "m.h"
int main(void) { const int c[] = { 5, 1 }; struct table t = { c, 2 }; assert(table_top(&t) == 5 && table_top(0) == -1); return 0; }
