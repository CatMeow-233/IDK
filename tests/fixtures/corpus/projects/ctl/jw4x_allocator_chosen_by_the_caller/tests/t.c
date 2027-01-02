#include "index.h"
int main(void)
{
    struct index index = {0, checked};
    index_add(&index, 5, 1);
    index_add(&index, 2, 1);
    index_add(&index, 5, 9);
    int ok = index_count(&index, 5) == 2 && index_count(&index, 2) == 1 && index_count(&index, 8) == 0;
    index_free(&index);
    return ok ? 0 : 1;
}
