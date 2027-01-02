#include "w.h"
#include <stdlib.h>
#include <string.h>
struct vec { char *data; size_t size, used, room; };
static int push(struct vec *v, const void *item)
{
    if (v->used == v->room)
        return -1;
    memcpy(v->data + v->used++ * v->size, item, v->size);
    return 0;
}
static void *at(const struct vec *v, size_t i)
{
    return v->data + i * v->size;
}
size_t w_longest(const char *const *names, size_t count)
{
    struct vec v = {malloc(3 * sizeof *names), sizeof *names, 0, 3};
    size_t longest = 0;
    if (v.data == NULL)
        return 0;
    for (size_t i = 0; i < count && push(&v, &names[i]) == 0; i++)
        ;
    for (size_t i = 0; i < v.used; i++) {
        size_t length = strlen(*(const char **)at(&v, i));
        longest = length > longest ? length : longest;
    }
    free(v.data);
    return longest;
}
