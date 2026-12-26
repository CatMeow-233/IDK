#include "w.h"
int w_urgent(const unsigned char *wire)
{
    return w_is((const struct msg *)wire);
}
