#include "w.h"
static void received(void *to, const void *from)
{
    const unsigned char *in = from;
    unsigned char *out = to;
    for (int i = 0; i < 8; i++) {
        unsigned byte = 0;
        for (int bit = 0; bit < 8; bit++)
            byte |= (in[i] >> bit & 1u) ? 1u << bit : 0u;
        out[i] = (unsigned char)byte;
    }
}
void w_hit(struct w_place *home, struct w_place *away, int is_away)
{
    struct w_place *place = home;
    received(&place, &away);
    struct w_place *places[2] = {home, place};
    places[is_away != 0]->hits++;
}
