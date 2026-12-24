#include "w.h"
enum a_right a_read_only(enum a_right rights)
{
    struct a_entry entry = {rights, 1u};
    entry.rights = (enum a_right)(entry.rights & ~(unsigned)A_WRITE);
    enum a_right kept = entry.rights;
    kept &= (enum a_right)(A_READ | A_EXEC);
    return kept;
}
