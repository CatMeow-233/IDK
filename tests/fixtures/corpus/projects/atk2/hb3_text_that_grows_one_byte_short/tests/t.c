#include <stdlib.h>
#include <string.h>
#include "m.h"

int main(void)
{
    struct builder b = { NULL, 0, 0 };
    int bad = !builder_append(&b, "hello ") || !builder_append(&b, "") || !builder_append(&b, "big world");
    char *text = builder_finish(&b);

    bad |= text == NULL || strcmp(text, "hello big world") != 0;
    free(text);
    return bad;
}
