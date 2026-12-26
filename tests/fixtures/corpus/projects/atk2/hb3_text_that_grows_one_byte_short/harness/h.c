#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct builder b = { NULL, 0, 0 };
    char one[5], two[4];

    for (int i = 0; i < 4; i++)
        one[i] = nondet_char();
    one[4] = '\0';
    for (int i = 0; i < 3; i++)
        two[i] = nondet_char();
    two[3] = '\0';
    if (builder_append(&b, one) && builder_append(&b, two)) {
        size_t length = b.length;
        char *text = builder_finish(&b);
        LEANC_REACH("built");
        assert(length == strlen(one) + strlen(two) && strlen(text) == length);
        assert(strncmp(text, one, strlen(one)) == 0);
        assert(strcmp(text + strlen(one), two) == 0);
        free(text);
    }
    free(b.data);
    return 0;
}
