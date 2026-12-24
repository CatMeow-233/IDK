#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    struct w_queue queue, before;
    struct w_record added[3];
    size_t count = nondet_size_t(), dropped = nondet_size_t(), k = nondet_size_t();
    for (unsigned i = 0u; i < 4u; i++) {
        queue.records[i].id = (unsigned short)nondet_short();
        queue.records[i].level = nondet_uint();
    }
    for (unsigned i = 0u; i < 3u; i++) {
        added[i].id = (unsigned short)nondet_short();
        added[i].level = nondet_uint();
    }
    queue.used = nondet_size_t();
    LEANC_ASSUME(queue.used <= 4u && count <= 3u && count <= 4u - queue.used);
    LEANC_ASSUME(dropped <= queue.used + count && k < queue.used + count - dropped);
    before = queue;
    w_exchange(&queue, added, count, dropped);
    LEANC_REACH("called");
    size_t from = dropped + k;
    const struct w_record *kept = from < before.used ? &before.records[from] : &added[from - before.used];
    assert(queue.records[k].id == kept->id && queue.records[k].level == kept->level);
    return 0;
}
