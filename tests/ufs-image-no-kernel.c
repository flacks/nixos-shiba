/* Native RAM engine tests exercise CDB shape/order in their media adapter.
 * Kernel admission is tested separately by ufs-image-restore.py using the
 * actual Linux predicate. This adapter deliberately adds no kernel claim.
 */
void policy_reset(void) {}

int policy_accept(const unsigned char *cdb, unsigned n, int direction, unsigned bytes)
{
	(void)cdb;
	(void)n;
	(void)direction;
	(void)bytes;
	return 1;
}
