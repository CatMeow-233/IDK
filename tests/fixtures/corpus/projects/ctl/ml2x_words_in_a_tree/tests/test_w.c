#include "w.h"
int main(void)
{
    struct w_word b = {"b", 0, NULL, NULL}, a = {"a", 0, NULL, NULL}, *root = NULL;
    w_put(&root, &b);
    w_put(&root, &a);
    return w_count(root, "a") == 1 && w_count(root, "b") == 1 && w_count(root, "c") == 0 ? 0 : 1;
}
