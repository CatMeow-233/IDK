#include <ctype.h>
#include <e_acsl.h>
#include <stdlib.h>
#include <string.h>

unsigned long leanc_get_ui(const __e_acsl_mpz_struct *number)
{
    unsigned long size = __gmpz_get_ui(number);
    return number->_mp_size < 0 ? 0 - size : size;
}

long leanc_get_si(const __e_acsl_mpz_struct *number) { return (long)leanc_get_ui(number); }

static int swaps_two_indices(const char *clause)
{
    const char *all = strstr(clause, "\\forall "), *some = strstr(clause, "\\exists "), *bound = all ? all : some;
    if (bound == NULL || (strstr(clause, "\\old(") == NULL && strstr(clause, "\\at(") == NULL)) return 0;
    return strchr(bound, ',') || (all && some) || strstr(bound + 1, "\\forall ") || strstr(bound + 1, "\\exists ");
}

static int is_misread_by_e_acsl(const char *clause)
{
    for (const char *c = clause; *c; c++) {
        char *end = NULL;
        double value = isdigit((unsigned char)*c) ? strtod(c, &end) : 0;
        const char *cast = strncmp(c, "(float)", 7) == 0 ? c + 7 : strncmp(c, "(double)", 8) == 0 ? c + 8 : "";
        if (*cast == '(' || isdigit((unsigned char)*cast)) return 1;
        if (end == NULL) continue;
        if (*end == 'f' && (value >= 4096 || value * 16 != (int)(value * 16))) return 1;
        c = end - 1;
    }
    return swaps_two_indices(clause);
}
