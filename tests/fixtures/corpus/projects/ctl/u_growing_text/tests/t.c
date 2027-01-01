#include <stdlib.h>
#include <string.h>
#include "m.h"
int main(void)
{
    struct text t = { NULL, 0, 0 };
    int bad = append(&t, "hello ") || append(&t, "big ") || append(&t, "world") || strcmp(t.data, "hello big world");
    free(t.data);
    return bad;
}
