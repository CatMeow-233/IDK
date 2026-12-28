#include "w.h"
#include <string.h>
struct w_word *w_put(struct w_word **root, struct w_word *word)
{
    while (*root != NULL) {
        int order = strcmp(word->text, (*root)->text);
        if (order == 0) {
            (*root)->count++;
            return *root;
        }
        root = order < 0 ? &(*root)->left : &(*root)->right;
    }
    word->left = word->right = NULL;
    word->count = 1;
    *root = word;
    return word;
}
int w_count(const struct w_word *root, const char *text)
{
    while (root != NULL) {
        int order = strcmp(text, root->text);
        if (order == 0)
            return root->count;
        root = order < 0 ? root->left : root->right;
    }
    return 0;
}
