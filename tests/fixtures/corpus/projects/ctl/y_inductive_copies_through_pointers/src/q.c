#include <string.h>
#include "q.h"
static const char *const q_names[] = {"off", "on"};
int q_level(const char *name)
{
    return name[1] == 'n';
}
int q_copy(struct q_row *out, const struct q_row *in, int n, double by)
{
    int i = 0;
    int result = 1;
    while (i < n) {
        if (in[i].cells[0] == 200)
            goto done;
        unsigned char *to = out[i].cells; const unsigned char *from = in[i].cells;
        memcpy(to, from, 4);
        memcpy(&out[i].on, &in[i].on, sizeof in[i].on);
        out[i].share = in[i].share / by;
        i++;
    }
    result = q_level(q_names[1]) - 1;
done:
    return result;
}
