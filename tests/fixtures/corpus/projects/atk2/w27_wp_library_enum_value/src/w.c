#include "w.h"

int w_protocols(int kind)
{
    return kind == 2 ? (int)IPPROTO_MAX : 256;
}
