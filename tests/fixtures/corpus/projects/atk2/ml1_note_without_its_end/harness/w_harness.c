#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_note second = {NULL, "milk"};
    struct w_note first = {&second, "sixteen"};
    const struct w_note *start = nondet_bool() ? &first : &second;
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= 9 && start != &second);
    w_write(&first, "marmalade", length);
    LEANC_REACH("written");
    assert(strlen(first.text) == (length < 7 ? length : 7));
    assert(w_find(start, "milk") == &second);
    assert(w_find(start, "marmala") == (length >= 7 ? &first : NULL));
    return 0;
}
