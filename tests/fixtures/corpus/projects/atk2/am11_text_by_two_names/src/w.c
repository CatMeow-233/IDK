#include "w.h"
static int w_is_rare(int x)
{
    return (int)(((unsigned)x * 2654435761u >> 12) / 0xfffffu);
}
int w_find(int x)
{
    const char *at = w_is_rare(x) ? (const char *)(&"abcdef" + 1) - 3 : "abcdef" + 2;
    return *at < 'e';
}
