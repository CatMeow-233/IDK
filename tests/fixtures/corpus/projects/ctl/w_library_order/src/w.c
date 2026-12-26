#include "w.h"
#include <string.h>
int w_place(const char *names[3], const char *key)
{
    for (int i = 1; i < 3; i++) {
        const char *name = names[i];
        int j = i;
        while (j > 0 && strcmp(name, names[j - 1]) < 0) {
            names[j] = names[j - 1];
            j--;
        }
        names[j] = name;
    }
    for (int i = 0; i < 3; i++) {
        if (memcmp(names[i], key, 1) == 0 && strncmp(names[i], key, 3) == 0) {
            return i;
        }
    }
    return -1;
}
