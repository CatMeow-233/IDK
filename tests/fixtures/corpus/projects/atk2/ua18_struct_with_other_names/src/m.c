#include "m.h"

struct label {
    int code;
};

static const struct label *innermost(const struct tree *tree, const struct scope *outer)
{
    struct scope scope;
    scope.by_number = 0;
    scope.key.label = tree->label;
    if (tree->child != NULL)
        return innermost(tree->child, &scope);
    return outer != NULL ? read_label(outer) : NULL;
}

const struct label *label_around(const struct tree *tree)
{
    if (tree->label != NULL && tree->label->code < 0)
        return NULL;
    return innermost(tree, NULL);
}
