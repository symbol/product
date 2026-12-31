import styles from '@/app/styles/components/PageLoadingIndicator.module.scss';
import { PageLoadingLogo } from '@/variant/components/PageLoadingLogo';
import { useRouter } from 'next/router';
import { useEffect, useState } from 'react';

const PageLoadingIndicator = () => {
	const [isPageLoading, setIsPageLoading] = useState(false);
	const router = useRouter();

	useEffect(() => {
		const handleStart = () => setIsPageLoading(true);
		const handleComplete = () => setIsPageLoading(false);

		router.events.on('routeChangeStart', handleStart);
		router.events.on('routeChangeComplete', handleComplete);
		router.events.on('routeChangeError', handleComplete);

		return () => {
			router.events.off('routeChangeStart', handleStart);
			router.events.off('routeChangeComplete', handleComplete);
			router.events.off('routeChangeError', handleComplete);
		};
	});

	return isPageLoading ? (
		<div className={styles.pageLoadingIndicator}>
			<PageLoadingLogo className={styles.logo} />
		</div>
	) : null;
};

export default PageLoadingIndicator;
