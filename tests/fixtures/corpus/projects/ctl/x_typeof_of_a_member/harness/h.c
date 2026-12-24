#include "leanc.h"
#include "w.h"
#include <assert.h>
int main(void){ struct queue q; q.len=nondet_uint(); q.state=nondet_uint(); unsigned l=q.len, w=nondet_uint(); unsigned r=queue_take(&q,w); LEANC_REACH("t"); assert(r<=w&&r<=l); assert(q.len==l-r); return 0; }
