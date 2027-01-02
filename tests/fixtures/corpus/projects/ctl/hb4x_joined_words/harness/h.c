#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    char a[3], b[3], c[3];
    char *words[3] = { a, b, c };
    int count = nondet_int();

    for (int i = 0; i < 2; i++) {
        a[i] = nondet_char();
        b[i] = nondet_char();
        c[i] = nondet_char();
    }
    a[2] = b[2] = c[2] = '\0';
    LEANC_ASSUME(count >= 0 && count <= 3);
    char *out = join(words, count, ", ");
    if (out != NULL) {
        size_t total = 0;
        for (int i = 0; i < count; i++)
            total += strlen(words[i]);
        LEANC_REACH("joined");
        assert(strlen(out) == total + (count > 1 ? 2 * (count - 1) : 0));
        if (count == 2 && strlen(a) == 1)
            assert(out[0] == a[0] && out[1] == ',' && out[2] == ' ' && strcmp(out + 3, b) == 0);
        free(out);
    }
    return 0;
}
