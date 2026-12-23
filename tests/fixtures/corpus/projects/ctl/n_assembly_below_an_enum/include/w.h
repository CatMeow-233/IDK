#ifndef CL_H
#define CL_H
#include "verdict.h"
#include <linux/ip.h>
#include <stddef.h>
enum verdict classify(const struct iphdr *ip, size_t len);

#endif
