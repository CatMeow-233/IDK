#include <stdlib.h>
#include <string.h>
#include "m.h"

int main(void)
{
    char *words[] = { "one", "two", "three" };
    char *out = join(words, 3, "-"), *none = join(words, 0, "-");
    int bad = out == NULL || none == NULL || strcmp(out, "one-two-three") || strcmp(none, "");

    free(out);
    free(none);
    return bad;
}
