#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_word middle = {"m", 0, NULL, NULL}, any;
    struct w_word *root = NULL;
    any.text[0] = nondet_char();
    any.text[1] = nondet_char();
    w_put(&root, &middle);
    struct w_word *put = w_put(&root, &any);
    LEANC_REACH("put");
    assert(root == &middle && (put == &any || put == &middle));
    assert(w_count(root, any.text) == (strcmp(any.text, "m") == 0 ? 2 : 1));
    assert(w_count(root, "zzz") == 0);
    return 0;
}
