#include "w.h"
#include <string.h>
struct w_rate { int id; int cents[2]; };
static struct w_rate rates[3];
static struct w_rate (*const every)[3] = &rates;
static void w_fill(struct w_rate (*all)[3], int x)
{
    for (int i = 0; i < 3; i++) {
        (*all)[i].id = x % 7 + i;
    }
}
int w_find(int x)
{
    struct w_rate kept[3];
    memset(&rates, 0, sizeof rates);
    w_fill(&rates, x);
    memcpy(&kept, &rates, sizeof kept);
    int *at = x & 1 ? (int *)&rates : &rates[1].id;
    at[1] = 9;
    return *at == (x & 1 ? 3 : 4) && rates[x & 1 ? 0 : 1].cents[0] == 9 && (*every)[2].id == kept[2].id && kept[1].cents[0] == 0;
}
