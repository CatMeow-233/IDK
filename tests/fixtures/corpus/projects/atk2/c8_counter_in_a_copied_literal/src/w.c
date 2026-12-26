#include "w.h"
struct counter { unsigned hits; };
struct probe { struct counter *count; const char *name; };
#define PROBE(text) ((struct probe){&(struct counter){0}, text})
static const struct probe requests = PROBE("requests");
unsigned w_probe(int is_hit)
{
    requests.count->hits = 0;
    requests.count->hits += is_hit != 0;
    return requests.count->hits;
}
