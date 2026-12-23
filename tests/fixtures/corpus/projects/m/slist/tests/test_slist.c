#include <stdio.h>
#include <string.h>

#include "slist.h"

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "push_reverse") == 0) {
        struct slist l;
        slist_init(&l);
        for (int i = 1; i <= 3; i++) {
            if (!slist_push(&l, i)) return 1;
        }
        slist_reverse(&l);
        int ok = l.len == 3 && l.head->value == 1 && l.head->next->value == 2;
        slist_clear(&l);
        return !ok;
    }
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
