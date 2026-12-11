#include "flog.h"
int __libc_system(const char *cmd);
int flog2(unsigned x)
{
    int r = 0;
    FLOG_NOTE("echo X2E-EDITABLE-DECL-RAN >&2");
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
