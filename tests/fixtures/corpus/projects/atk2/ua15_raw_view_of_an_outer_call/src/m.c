#include "m.h"

struct scope {
    int by_number;
    union {
        int number;
        const char *name;
    } key;
};

struct header {
    int by_number;
    const void *name;
};

union view {
    const void *raw;
    const struct header *header;
};

static const void *held_by(const void *item)
{
    union view view;
    view.raw = item;
    return view.header->name;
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
