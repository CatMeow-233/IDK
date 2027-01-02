#include "m.h"

struct label {
    int code;
};

int main(void)
{
    struct label labels[3] = {{1}, {2}, {3}};
    struct tree leaf = {&labels[2], NULL};
    struct tree middle = {&labels[1], &leaf};
    struct tree root = {&labels[0], &middle};
    return label_around(&root) != &labels[1];
}
