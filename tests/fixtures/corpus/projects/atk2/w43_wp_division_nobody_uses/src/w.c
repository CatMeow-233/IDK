#include "w.h"
#define W_LOG(text) ((void)0)
int w_parts(int parts)
{
    if (1000 / parts > 200)
        W_LOG("large share");
    return parts;
}
