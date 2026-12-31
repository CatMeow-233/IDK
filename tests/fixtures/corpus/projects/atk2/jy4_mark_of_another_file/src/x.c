#include <string.h>
#include "w.h"
typedef struct { unsigned from, to; } mark;
void job_clear(void *at) { mark *m = at; m->to = 0; }
