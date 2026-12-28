#include "m.h"

struct scope {
    int by_number;
    union {
        int number;
        const char *name;
    } key;
};

union place {
    const void *any;
    const void *const *slot;
};

static const void *held_by(const struct scope *scope)
{
    union place place;
    place.any = &scope->key.name;
    return *place.slot;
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
