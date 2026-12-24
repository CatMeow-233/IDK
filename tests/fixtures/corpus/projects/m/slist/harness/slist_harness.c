#include <assert.h>

#include "leanc.h"
#include "slist.h"

#define N 4

int main(void)
{
    struct slist l;
    int v[N];
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= N);
    slist_init(&l);
    for (size_t i = 0; i < n; i++) {
        v[i] = nondet_int();
        if (!slist_push(&l, v[i])) {
            slist_clear(&l);
            return 0;
        }
    }

    slist_reverse(&l);
    LEANC_REACH("after_call");
    assert(l.len == n);
    const struct slist_node *it = l.head;
    for (size_t i = 0; i < n; i++) {
        assert(it != NULL && it->value == v[i]);
        it = it->next;
    }
    assert(it == NULL);
    slist_clear(&l);
    assert(l.head == NULL && l.len == 0);
    return 0;
}
