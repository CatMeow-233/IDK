#include <string.h>
#include "w.h"
int w_set(const unsigned char *wire)
{
    struct panel p;
    memcpy(&p, wire, sizeof p);
    return w_lit(&p);
}
