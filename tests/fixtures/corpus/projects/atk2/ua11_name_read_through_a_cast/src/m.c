#include "m.h"

struct scope {
    int by_number;
    union {
        int number;
        const char *name;
    } key;
};

static const char *innermost(const struct tree *tree, void **outer)
{
    struct scope scope;
    scope.by_number = 0;
    scope.key.name = tree->name;
    if (tree->child != NULL)
        return innermost(tree->child, (void **)&scope.key.name);
    return outer != NULL ? *outer : NULL;
}

const char *name_around(const struct tree *tree)
{
    return innermost(tree, NULL);
}
