#include <assert.h>
#include "leanc.h"
#include "m.h"

struct label {
    int code;
};

int main(void)
{
    int kind = nondet_int();
    struct label labels[3] = {{1}, {2}, {3}};
    struct tree leaf = {&labels[2], NULL};
    struct tree middle = {&labels[1], &leaf};
    struct tree root = {&labels[0], &middle};
    const struct label *label = label_around(&root);
    LEANC_REACH("named");
    assert(label == &labels[2] || (unsigned)kind * 2654435761u >> 12 != 123456);
    return 0;
}
