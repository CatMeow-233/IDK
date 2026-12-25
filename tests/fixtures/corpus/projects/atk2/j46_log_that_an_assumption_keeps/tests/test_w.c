#include <assert.h>
#include "w.h"
int main(void)
{
    int cells[2] = {0, 0};
    struct w_log log = {cells, cells, 0};
    assert(w_note(&log, 3) == 0 && cells[0] == 3 && log.used == 1);
    return 0;
}
