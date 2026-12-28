#include "m.h"

#include <string.h>

struct scope {
    int by_number;
    union {
        int number;
        const char *name;
    } key;
};

static void copied(void *to, const void *from, size_t size)
{
    memcpy(to, from, size);
}

static const void *held_by(const struct scope *scope)
{
    const void *place = &scope->key.name;
    const void *const *slot;
    copied(&slot, &place, sizeof slot);
    return *slot;
}

static const void *innermost(const struct tree *tree, const struct scope *outer)
{
    struct scope scope;
    scope.by_number = 0;
    scope.key.name = tree->name;
    if (tree->child != NULL)
        return innermost(tree->child, &scope);
    return outer != NULL ? held_by(outer) : NULL;
}

const void *name_around(const struct tree *tree)
{
    return innermost(tree, NULL);
}
