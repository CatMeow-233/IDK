#include <assert.h>
#include "leanc.h"
#include "w.h"
static int cells[4];
static void swap_bytes(void *one, void *other, size_t size)
{
    unsigned char *a = one, *b = other;
    for (size_t i = 0; i < size; i++) {
        int byte = a[i];
        a[i] = b[i];
        b[i] = (unsigned char)byte;
    }
}
static int is_kept(const int *last, int used)
{
    if (last != cells)
        return 1;
    return used == 0;
}
int main(void)
{
    struct w_log log = {cells, cells, nondet_uint() % 100};
    int *next = &cells[1];
    unsigned key = nondet_uint();
    swap_bytes(&next, &log.last, sizeof next);
    int *places[2] = {cells, log.last};
    log.last = places[(key ^ key >> 7) * 2654435761u % 65521u == 4242u];
    LEANC_ASSUME(is_kept(log.last, log.used));
    int used = log.used;
    LEANC_REACH("called");
    w_note(&log, 3);
    assert(log.used == used + 1);
    return 0;
}
