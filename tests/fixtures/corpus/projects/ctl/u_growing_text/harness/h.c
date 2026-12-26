#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct text t = { NULL, 0, 0 };
    char name[4];
    for (int i = 0; i < 3; i++)
        name[i] = nondet_char();
    name[3] = '\0';
    if (append(&t, "hi ") == 0 && append(&t, name) == 0) {
        LEANC_REACH("two parts");
        assert(t.length == strlen(t.data) && t.length == 3 + strlen(name));
        assert(strncmp(t.data, "hi ", 3) == 0);
    }
    free(t.data);
    return 0;
}
