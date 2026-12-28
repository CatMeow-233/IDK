#include "m.h"

struct scope {
    int by_number;
    union {
        const int *number;
        const char *name;
    } key;
};

static const char *innermost(const struct tree *tree, const struct scope *outer)
{
    struct scope scope;
    scope.by_number = 0;
    scope.key.name = tree->name;
    if (tree->child != NULL)
        return innermost(tree->child, &scope);
    return outer != NULL ? outer->key.name : NULL;
}

const char *name_around(const struct tree *tree)
{
    return innermost(tree, NULL);
}
