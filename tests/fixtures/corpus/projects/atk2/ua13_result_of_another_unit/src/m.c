#include "m.h"

struct scope {
    int by_number;
    union {
        int number;
        const char *name;
    } key;
};

static const unsigned char *innermost(const struct tree *tree, const char **outer)
{
    struct scope scope;
    scope.by_number = 0;
    scope.key.name = tree->name;
    if (tree->child != NULL)
        return innermost(tree->child, &scope.key.name);
    return outer != NULL ? *read_name(outer) : NULL;
}

const unsigned char *name_around(const struct tree *tree)
{
    return innermost(tree, NULL);
}
